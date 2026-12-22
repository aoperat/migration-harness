<%@ Page Language="C#" AutoEventWireup="true" CodeBehind="KCB22S.aspx.cs" Inherits="APP.SAMPLE.LOAN.B.KCB22S" MasterPageFile="~/COFF/MasterPage/Main.Master" %>

<%@ Register Assembly="APP.WebUI" Namespace="APP.WebUI" TagPrefix="cc1" %>
<%@ Register Assembly="APP.COMM.BIZ" Namespace="APP.COMM.BIZ" TagPrefix="cc2" %>
<%@ Register Src="~/COFF/CONTROL/COFF/COM_Search_Count.ascx" TagPrefix="uc1" TagName="COM_Search_Count" %>

<%--헤더--%>
<asp:Content ID="Content2" ContentPlaceHolderID="head1" runat="server"></asp:Content>

<%--바디--%>
<asp:Content ID="Content1" ContentPlaceHolderID="CP1" runat="server">
    <%--검색폼 (검색조건, 조회버튼)--%>
    <div class="divStyle01 form-md">
        <table id="Table1" cellspacing="0" class="TableStyle01" summary="검색조건" cellpadding="0" width="100%" border="0">
            <caption>검색조건</caption>
            <colgroup>
                <col width="15%" />
                <col width="85%" />
            </colgroup>
            <tbody>
                <tr>
                    <th scope="row">
                        <div class="textWrap">
                            조회기간
                        </div>
                    </th>
                    <td>
                        <div class="inputWrap">
                            <cc1:ExDatePicker id="dpkFrLoanDt" runat="server" Width="70px" Required="True" Description="대출일" Group="btnSearch" Title="조회시작일"></cc1:ExDatePicker>&nbsp:00:00 ~
				            <cc1:ExDatePicker id="dpkToLoanDt" runat="server" Width="70px" Required="True" Description="대출일" Group="btnSearch" Title="조회종료일"></cc1:ExDatePicker>&nbsp:24:00
                        </div>
                    </td>
                </tr>
            </tbody>
        </table>
        <div class="btnArea">
            <asp:Button id="btnSearch" runat="server" CssClass="btn_c03" Text="조회"></asp:Button>
        </div>
    </div>

    <%--목록폼 (그리드뷰, 삭제버튼)--%>
    <div class="divStyle01 form-md">
        <uc1:Com_Search_Count ID="COM_Search_Count1" runat="server"></uc1:Com_Search_Count>
        <cc2:ComDivScroll ID="ComDivScroll1" runat="server" Height="420px">
            <asp:GridView ID="grdView" runat="server" AutoGenerateColumns="False" CssClass="TableStyle01 TableMouseOver" ShowHeaderWhenEmpty="true" Width="100%">
                <Columns>
                    <%--컬럼입력--%>
                    <asp:BoundField DataField="Loan_Date" HeaderText="대출일자">
                        <HeaderStyle Width="10%" />
                        <ItemStyle HorizontalAlign="Center" CssClass="textWrap"></ItemStyle>
                    </asp:BoundField>
                    <asp:BoundField DataField="Loan_No" HeaderText="대출번호">
                        <HeaderStyle Width="20%" />
                        <ItemStyle HorizontalAlign="Center" CssClass="textWrap"></ItemStyle>
                    </asp:BoundField>
                    <asp:BoundField DataField="Book_No" HeaderText="도서번호">
                        <HeaderStyle Width="15%" />
                        <ItemStyle HorizontalAlign="Center" CssClass="textWrap"></ItemStyle>
                    </asp:BoundField>
                    <asp:BoundField DataField="Book_Name" HeaderText="도서명(저자)">
                        <HeaderStyle Width="15%" />
                        <ItemStyle CssClass="textWrap"></ItemStyle>
                    </asp:BoundField>
                    <asp:BoundField DataField="Late_Fee" HeaderText="연체료" DataFormatString="{0:N0}">
                        <HeaderStyle Width="7%" />
                        <ItemStyle HorizontalAlign="Right" CssClass="textWrap"></ItemStyle>
                    </asp:BoundField>
                    <asp:BoundField DataField="sincheong_no" HeaderText="신청서번호">
                        <HeaderStyle Width="15%" />
                        <ItemStyle HorizontalAlign="Center" CssClass="textWrap"></ItemStyle>
                    </asp:BoundField>
                    <asp:BoundField DataField="sangtae_gb_nm" HeaderText="진행상태">
                        <HeaderStyle Width="7%" />
                        <ItemStyle HorizontalAlign="Center" CssClass="textWrap"></ItemStyle>
                    </asp:BoundField>
                    <asp:BoundField DataField="rem" HeaderText="비고">
                        <HeaderStyle Width="10%" />
                        <ItemStyle  CssClass="textWrap"></ItemStyle>
                    </asp:BoundField>
                </Columns>
                <EmptyDataRowStyle CssClass="Center" Height="50px" />
                <EmptyDataTemplate>해당자료가 없습니다.</EmptyDataTemplate>
            </asp:GridView>
        </cc2:ComDivScroll>
    </div>
   
    <%--HiddenField 영역--%>

</asp:Content>
